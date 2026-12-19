# ft_list_foreach

Fichiers à rendre : `ft_list_foreach.c`
Autorisé : aucune

Écrivez une fonction qui prend une liste et un pointeur de fonction, et
applique cette fonction à chaque élément de la liste.

Prototype :

    void ft_list_foreach(t_list *begin_list, void (*f)(void *));

La fonction pointée par `f` sera utilisée ainsi :

    (*f)(list_ptr->data);

Le fichier `ft_list.h` vous est fourni (il est déposé dans votre dossier de rendu).
Incluez-le (`#include "ft_list.h"`), vous n'avez pas à le rendre. Il contient :

    typedef struct    s_list
    {
        struct s_list *next;
        void          *data;
    }                 t_list;
